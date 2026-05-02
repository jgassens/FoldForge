"""HPC submission helpers for FoldForge."""

from foldfoundry.hpc.bundle import (
    HpcBundle,
    prepare_hpc_bundle,
    read_slurm_plan,
    verify_plan_manifest,
)
from foldfoundry.hpc.profiles import (
    HpcProfile,
    HpcProfileSet,
    builtin_profiles,
    default_profile_path,
    load_hpc_profiles,
    profile_snapshot_yaml,
)
from foldfoundry.hpc.transport import (
    DoctorResult,
    FetchResult,
    HpcCommandError,
    KeychainPasswordAuth,
    StatusResult,
    SubmissionResult,
    build_ssh_connect_command,
    cancel_submission,
    connect_profile,
    doctor_profile,
    fetch_submission,
    status_submission,
    submit_plan,
)

__all__ = [
    "DoctorResult",
    "FetchResult",
    "HpcBundle",
    "HpcCommandError",
    "HpcProfile",
    "HpcProfileSet",
    "KeychainPasswordAuth",
    "StatusResult",
    "SubmissionResult",
    "build_ssh_connect_command",
    "builtin_profiles",
    "cancel_submission",
    "connect_profile",
    "default_profile_path",
    "doctor_profile",
    "fetch_submission",
    "load_hpc_profiles",
    "prepare_hpc_bundle",
    "profile_snapshot_yaml",
    "read_slurm_plan",
    "status_submission",
    "submit_plan",
    "verify_plan_manifest",
]
