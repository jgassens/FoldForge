"""Prepare and verify FoldForge HPC submission bundles."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from foldfoundry.backends.alphafold3 import write_af3_json
from foldfoundry.errors import ExportError
from foldfoundry.hpc.profiles import HpcProfile, profile_snapshot_yaml
from foldfoundry.hpc.slurm import remote_join, render_sbatch_script, safe_job_name
from foldfoundry.models import FoldSpec

PLAN_FILENAME = "slurm_plan.json"
SUBMISSION_FILENAME = "slurm_submission.json"
MANIFEST_FILENAME = "manifest.sha256"


@dataclass(frozen=True, slots=True)
class HpcBundle:
    """Prepared HPC bundle paths."""

    bundle_dir: Path
    input_json: Path
    sbatch_script: Path
    plan_json: Path
    manifest: Path
    readme: Path
    profile_snapshot: Path


def prepare_hpc_bundle(
    spec: FoldSpec,
    *,
    source_job: Path,
    profile_name: str,
    profile: HpcProfile,
    output_dir: Path,
    backend: str,
    force: bool = False,
) -> HpcBundle:
    """Create a local, reviewable G2 bundle without contacting the cluster."""
    if backend != "alphafold3":
        raise ExportError(f"unsupported HPC backend {backend!r}")
    if spec.backend != "alphafold3":
        raise ExportError("HPC AF3 prepare requires FoldSpec backend 'alphafold3'")
    profile.require_concrete_paths()

    bundle_dir = output_dir.expanduser().resolve()
    if bundle_dir.exists() and not bundle_dir.is_dir():
        raise ExportError(f"{bundle_dir}: bundle output must be a directory")
    bundle_dir.mkdir(parents=True, exist_ok=True)
    (bundle_dir / "logs").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "outputs").mkdir(parents=True, exist_ok=True)

    job_name = safe_job_name(spec.name)
    remote_work_dir = remote_join(profile.remote_work_root, job_name)
    input_json = bundle_dir / "input.json"
    sbatch_script = bundle_dir / "job.sbatch"
    readme = bundle_dir / "README.md"
    profile_snapshot = bundle_dir / "profile_snapshot.redacted.yaml"
    manifest = bundle_dir / MANIFEST_FILENAME
    plan_json = bundle_dir / PLAN_FILENAME

    write_af3_json(spec, input_json, force=force)
    sbatch_text = render_sbatch_script(
        profile,
        job_name=job_name,
        remote_work_dir=remote_work_dir,
    )
    _write_text(sbatch_script, sbatch_text, force=force)
    _write_text(profile_snapshot, profile_snapshot_yaml(profile), force=force)
    _write_text(
        readme,
        _bundle_readme(
            profile=profile,
            profile_name=profile_name,
            job_name=job_name,
            remote_work_dir=remote_work_dir,
        ),
        force=force,
    )

    manifest_entries = {
        "input.json": sha256_file(input_json),
        "job.sbatch": sha256_file(sbatch_script),
        "README.md": sha256_file(readme),
        "profile_snapshot.redacted.yaml": sha256_file(profile_snapshot),
    }
    _write_manifest(manifest, manifest_entries, force=force)
    plan = {
        "schema_version": 1,
        "backend": backend,
        "profile_name": profile_name,
        "job_name": job_name,
        "created_at": datetime.now(UTC).isoformat(),
        "foldspec_sha256": sha256_file(source_job),
        "input_json_sha256": manifest_entries["input.json"],
        "sbatch_sha256": manifest_entries["job.sbatch"],
        "manifest_sha256": sha256_file(manifest),
        "local_bundle_dir": str(bundle_dir),
        "remote_work_dir": remote_work_dir,
        "remote_output_dir": remote_join(remote_work_dir, "outputs"),
        "remote_log_dir": remote_join(remote_work_dir, "logs"),
        "scratch_policy": "copy-in, run in scratch, copy-out, cleanup",
        "requires_explicit_submit": True,
        "preempt_policy_acknowledged": profile.preempt_policy_acknowledged,
        "profile_snapshot_redacted": profile.redacted_snapshot(),
    }
    _write_json(plan_json, plan, force=force)
    return HpcBundle(
        bundle_dir=bundle_dir,
        input_json=input_json,
        sbatch_script=sbatch_script,
        plan_json=plan_json,
        manifest=manifest,
        readme=readme,
        profile_snapshot=profile_snapshot,
    )


def read_slurm_plan(path: Path) -> dict[str, Any]:
    """Read a SLURM plan JSON file."""
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ExportError(f"{path}: could not read SLURM plan: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ExportError(f"{path}: SLURM plan must be a JSON object")
    payload = cast(dict[str, Any], loaded)
    if payload.get("schema_version") != 1:
        raise ExportError(f"{path}: unsupported SLURM plan schema")
    return payload


def verify_plan_manifest(plan_path: Path) -> dict[str, str]:
    """Verify bundle files against hashes recorded in the SLURM plan."""
    plan = read_slurm_plan(plan_path)
    bundle_dir = Path(str(plan["local_bundle_dir"]))
    input_json = bundle_dir / "input.json"
    sbatch = bundle_dir / "job.sbatch"
    manifest = bundle_dir / MANIFEST_FILENAME
    expected = {
        "input.json": str(plan["input_json_sha256"]),
        "job.sbatch": str(plan["sbatch_sha256"]),
        MANIFEST_FILENAME: str(plan["manifest_sha256"]),
    }
    actual = {
        "input.json": sha256_file(input_json),
        "job.sbatch": sha256_file(sbatch),
        MANIFEST_FILENAME: sha256_file(manifest),
    }
    mismatches = [
        name for name, expected_hash in expected.items() if actual.get(name) != expected_hash
    ]
    if mismatches:
        raise ExportError(f"{plan_path}: manifest hash mismatch for {', '.join(mismatches)}")
    return actual


def sha256_file(path: Path) -> str:
    """Return the SHA256 hex digest for a file."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise ExportError(f"{path}: could not hash file: {exc}") from exc
    return digest.hexdigest()


def _write_text(path: Path, text: str, *, force: bool) -> None:
    if path.exists() and not force:
        raise ExportError(f"{path}: file exists; pass --force to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")


def _write_json(path: Path, payload: dict[str, Any], *, force: bool) -> None:
    _write_text(path, json.dumps(payload, indent=2, sort_keys=True), force=force)


def _write_manifest(path: Path, entries: dict[str, str], *, force: bool) -> None:
    lines = [f"{digest}  {name}" for name, digest in sorted(entries.items())]
    _write_text(path, "\n".join(lines), force=force)


def _bundle_readme(
    *,
    profile: HpcProfile,
    profile_name: str,
    job_name: str,
    remote_work_dir: str,
) -> str:
    log_path = remote_join(remote_work_dir, profile.output_pattern)
    return f"""# FoldForge G2 Bundle: {job_name}

This bundle was prepared locally. Review `input.json`, `job.sbatch`, and
`manifest.sha256` before submitting.

Equivalent commands:

```bash
foldforge hpc doctor --profile {profile_name}
foldforge hpc submit {PLAN_FILENAME}
foldforge hpc status {SUBMISSION_FILENAME}
foldforge hpc fetch {SUBMISSION_FILENAME} --out-dir results
```

Manual G2 inspection:

```bash
ssh {profile.ssh_target}
squeue --me
sacct -j <jobid> --format=JobID,State,ExitCode,Elapsed,MaxRSS --parsable2
tail -f {log_path}
```

Remote work directory:

```text
{remote_work_dir}
```
"""
