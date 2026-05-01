"""SLURM script rendering for FoldForge HPC bundles."""

from __future__ import annotations

import shlex
from pathlib import PurePosixPath

from foldfoundry.hpc.profiles import HpcProfile

CONTAINER_WORK_DIR = "/work"
CONTAINER_MODEL_DIR = "/models"
CONTAINER_DATABASE_DIR = "/databases"


def safe_job_name(name: str) -> str:
    """Return a SLURM-safe job name derived from a FoldSpec name."""
    safe = "".join(char if char.isalnum() or char in "._-" else "_" for char in name)
    return safe.strip("._-") or "foldforge_job"


def remote_join(root: str, *parts: str) -> str:
    """Join remote POSIX path fragments without local filesystem assumptions."""
    current = PurePosixPath(root)
    for part in parts:
        current = current / part
    return str(current)


def shell_quote_remote_path(path: str) -> str:
    """Quote a remote shell path while preserving home-directory expansion."""
    if path == "~":
        return '"${HOME}"'
    if path.startswith("~/"):
        return '"${HOME}/' + path[2:] + '"'
    return shlex.quote(path)


def render_sbatch_script(
    profile: HpcProfile,
    *,
    job_name: str,
    remote_work_dir: str,
) -> str:
    """Render a defensive G2 SLURM batch script."""
    output_path = remote_join(remote_work_dir, profile.output_pattern)
    error_path = remote_join(remote_work_dir, profile.error_pattern)
    lines = [
        "#!/bin/bash",
        f"#SBATCH --job-name={job_name}",
        f"#SBATCH --partition={profile.partition}",
        f"#SBATCH --nodes={profile.nodes}",
        f"#SBATCH --ntasks={profile.ntasks}",
        f"#SBATCH --cpus-per-task={profile.cpus_per_task}",
        f"#SBATCH --mem={profile.memory}",
        f"#SBATCH --time={profile.time}",
        f"#SBATCH --gres={profile.gres}",
        f"#SBATCH --output={output_path}",
        f"#SBATCH --error={error_path}",
    ]
    if profile.account is not None:
        lines.append(f"#SBATCH --account={profile.account}")
    if profile.qos is not None:
        lines.append(f"#SBATCH --qos={profile.qos}")
    if profile.constraint is not None:
        lines.append(f"#SBATCH --constraint={profile.constraint}")
    if profile.reservation is not None:
        lines.append(f"#SBATCH --reservation={profile.reservation}")
    if profile.requeue:
        lines.append("#SBATCH --requeue")
    lines.extend(
        [
            "",
            "set -euo pipefail",
            "",
            "module list",
        ]
    )
    for module in profile.modules:
        lines.append(f"module load {module}")
    lines.extend(
        [
            "",
            f"REMOTE_WORK_DIR={shlex.quote(remote_work_dir)}",
            f"SCRATCH_ROOT={shell_quote_remote_path(profile.scratch_root)}",
            f"COPY_PARTIAL_OUTPUTS_ON_EXIT={'1' if profile.copy_partial_outputs_on_exit else '0'}",
            f"KEEP_SCRATCH_ON_FAILURE={'1' if profile.keep_scratch_on_failure else '0'}",
            'SCRATCH_JOB_DIR="$(mktemp -d "${SCRATCH_ROOT}/'
            'foldforge-${SLURM_JOB_ID:-manual}-XXXXXX")"',
            "",
            "copy_out() {",
            '  mkdir -p "${REMOTE_WORK_DIR}/outputs" "${REMOTE_WORK_DIR}/logs"',
            '  if [[ -n "${SCRATCH_JOB_DIR:-}" && -d "${SCRATCH_JOB_DIR}" ]]; then',
            '    rsync -a "${SCRATCH_JOB_DIR}/" "${REMOTE_WORK_DIR}/outputs/" || true',
            "  fi",
            "}",
            "",
            "cleanup() {",
            '  local exit_code="${1:-0}"',
            '  if [[ "${exit_code}" == "0" || "${COPY_PARTIAL_OUTPUTS_ON_EXIT}" == "1" ]]; then',
            "    copy_out",
            "  else",
            '    echo "FoldForge: failure detected; partial output copy disabled by profile." >&2',
            "  fi",
            '  if [[ "${exit_code}" != "0" && "${KEEP_SCRATCH_ON_FAILURE}" == "1" ]]; then',
            '    echo "FoldForge: preserving scratch directory after failure: '
            '${SCRATCH_JOB_DIR}" >&2',
            "    return",
            "  fi",
            '  if [[ -n "${SCRATCH_JOB_DIR:-}" && "${SCRATCH_JOB_DIR}" == '
            '"${SCRATCH_ROOT}"/foldforge-* ]]; then',
            '    rm -rf "${SCRATCH_JOB_DIR}"',
            "  fi",
            "}",
            "",
            "trap 'cleanup $?' EXIT",
            "",
            'mkdir -p "${REMOTE_WORK_DIR}/logs" "${REMOTE_WORK_DIR}/outputs"',
            'rsync -a "${REMOTE_WORK_DIR}/input.json" "${SCRATCH_JOB_DIR}/input.json"',
            'cd "${SCRATCH_JOB_DIR}"',
            "",
            _render_apptainer_command(profile),
            "",
        ]
    )
    return "\n".join(lines)


def _render_apptainer_command(profile: HpcProfile) -> str:
    first_line = " ".join(
        shlex.quote(token) for token in [profile.container_runtime, "exec", *profile.apptainer_args]
    )
    lines = [
        first_line,
        '--bind "${SCRATCH_JOB_DIR}:/work"',
        "--bind " + shlex.quote(f"{profile.model_dir}:{CONTAINER_MODEL_DIR}:ro"),
        "--bind " + shlex.quote(f"{profile.database_dir}:{CONTAINER_DATABASE_DIR}:ro"),
        shlex.quote(profile.container_image),
        *(shlex.quote(token) for token in profile.af3_command),
        f"--json_path={CONTAINER_WORK_DIR}/input.json",
        f"--model_dir={CONTAINER_MODEL_DIR}",
        f"--db_dir={CONTAINER_DATABASE_DIR}",
        f"--output_dir={CONTAINER_WORK_DIR}/output",
    ]
    return " \\\n  ".join(lines)
