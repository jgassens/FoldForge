"""HPC profile loading and validation."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from foldfoundry.errors import ExportError

PROFILE_ENV_VAR = "FOLDFORGE_HPC_PROFILE_PATH"
DEFAULT_PROFILE_PATH = Path("~/.foldforge/hpc-profiles.yaml")

_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_SSH_TARGET_RE = re.compile(r"^[A-Za-z0-9_.-]+(@[A-Za-z0-9_.-]+)?$")
_SSH_CONTROL_PATH_RE = re.compile(r"^[A-Za-z0-9_.%:@~/-]+$")
_SSH_CONTROL_PERSIST_RE = re.compile(r"^[A-Za-z0-9]+$")
_MODULE_RE = re.compile(r"^[A-Za-z0-9_.+/-]+$")
_TIME_RE = re.compile(r"^([0-9]+-)?[0-9]{1,2}:[0-9]{2}(:[0-9]{2})?$")
_MEMORY_RE = re.compile(r"^[0-9]+[KMGTP]?$")
_GRES_RE = re.compile(r"^gpu(:[A-Za-z0-9_.-]+)?:[0-9]+$")
_PATTERN_RE = re.compile(r"^[A-Za-z0-9_.%/-]+$")
_UNSAFE_PATH_CHARS = re.compile(r"[;&|`$(){}\\]")
_PLACEHOLDER_RE = re.compile(r"<[^>]+>")

GPU_VRAM_GB = {
    "nvidia_h100_nvl": 94,
    "nvidia_a100-sxm4-80gb": 80,
    "nvidia_a100_80gb_pcie": 80,
    "nvidia_a100-sxm4-40gb": 40,
    "nvidia_a100_3g.20gb": 20,
    "nvidia_a100_80gb_pcie_1g.10gb": 10,
    "nvidia_a100_80gb_pcie_3g.40gb": 40,
    "nvidia_a30": 24,
    "nvidia_a30_1g.6gb": 6,
    "nvidia_a30_2g.12gb": 12,
    "nvidia_a30_4g.24gb": 24,
    "nvidia_geforce_rtx_3090": 24,
    "nvidia_rtxpro6000": 96,
    "tesla_p100-pcie-16gb": 16,
    "tesla_v100-pcie-16gb": 16,
}


class HpcProfile(BaseModel):
    """A FoldForge HPC profile for one SLURM-like target."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    ssh_target: str = "ganymede2"
    ssh_alias: str | None = None
    ssh_user: str | None = None
    ssh_host: str | None = None
    ssh_control_path: str | None = "~/.foldforge/ssh/cm-%C"
    ssh_control_persist: str = "30m"
    remote_work_root: str
    scratch_root: str = "~/scratch"
    partition: str
    nodes: int = Field(default=1, ge=1)
    ntasks: int = Field(default=1, ge=1)
    cpus_per_task: int = Field(default=8, ge=1)
    tasks_per_node: int | None = Field(default=None, ge=1)
    cpus_per_gpu: int | None = Field(default=None, ge=1)
    gpus: int = Field(default=1, ge=0)
    gpu_type: str | None = None
    memory: str = "64G"
    time: str = "08:00:00"
    gres: str = "gpu:nvidia_h100_nvl:1"
    account: str | None = None
    qos: str | None = None
    constraint: str | None = None
    reservation: str | None = None
    output_pattern: str = "logs/slurm-%x-%j.out"
    error_pattern: str = "logs/slurm-%x-%j.err"
    requeue: bool = False
    preempt_policy_acknowledged: bool = False
    keep_scratch_on_failure: bool = False
    copy_partial_outputs_on_exit: bool = True
    modules: list[str] = Field(default_factory=lambda: ["apptainer"])
    container_runtime: Literal["apptainer"] = "apptainer"
    container_image: str
    apptainer_args: list[str] = Field(default_factory=lambda: ["--nv"])
    model_dir: str
    database_dir: str
    af3_command: list[str] = Field(
        default_factory=lambda: ["python", "/app/alphafold/run_alphafold.py"]
    )

    @field_validator(
        "partition",
        "account",
        "qos",
        "constraint",
        "reservation",
        "gpu_type",
    )
    @classmethod
    def validate_name_fields(cls, value: str | None) -> str | None:
        """Validate names that are used in SSH or SBATCH scalar contexts."""
        if value is None:
            return None
        if not _NAME_RE.fullmatch(value):
            raise ValueError(f"{value!r} must match {_NAME_RE.pattern}")
        return value

    @field_validator("ssh_target", "ssh_alias", "ssh_user", "ssh_host")
    @classmethod
    def validate_ssh_names(cls, value: str | None) -> str | None:
        """Validate SSH aliases and user@host targets without allowing shell syntax."""
        if value is None:
            return None
        if not _SSH_TARGET_RE.fullmatch(value):
            raise ValueError(f"{value!r} must match {_SSH_TARGET_RE.pattern}")
        return value

    @field_validator("ssh_control_path")
    @classmethod
    def validate_ssh_control_path(cls, value: str | None) -> str | None:
        """Validate local SSH ControlPath syntax."""
        if value is None:
            return None
        if not _SSH_CONTROL_PATH_RE.fullmatch(value):
            raise ValueError(f"{value!r} must match {_SSH_CONTROL_PATH_RE.pattern}")
        return value

    @field_validator("ssh_control_persist")
    @classmethod
    def validate_ssh_control_persist(cls, value: str) -> str:
        """Validate SSH ControlPersist duration syntax used in profile data."""
        if not _SSH_CONTROL_PERSIST_RE.fullmatch(value):
            raise ValueError(f"{value!r} must match {_SSH_CONTROL_PERSIST_RE.pattern}")
        return value

    @field_validator("time")
    @classmethod
    def validate_time(cls, value: str) -> str:
        """Validate SLURM time strings before rendering #SBATCH directives."""
        if not _TIME_RE.fullmatch(value):
            raise ValueError(f"{value!r} must match {_TIME_RE.pattern}")
        return value

    @field_validator("memory")
    @classmethod
    def validate_memory(cls, value: str) -> str:
        """Validate SLURM memory strings before rendering #SBATCH directives."""
        if not _MEMORY_RE.fullmatch(value):
            raise ValueError(f"{value!r} must match {_MEMORY_RE.pattern}")
        return value

    @field_validator("gres")
    @classmethod
    def validate_gres(cls, value: str) -> str:
        """Validate SLURM generic resource requests."""
        if not _GRES_RE.fullmatch(value):
            raise ValueError(f"{value!r} must match {_GRES_RE.pattern}")
        return value

    @field_validator("output_pattern", "error_pattern")
    @classmethod
    def validate_output_pattern(cls, value: str) -> str:
        """Validate output/error patterns before rendering #SBATCH directives."""
        if value.startswith("/") or value.startswith("~"):
            raise ValueError("output/error patterns must be relative to the remote work directory")
        if not _PATTERN_RE.fullmatch(value):
            raise ValueError(f"{value!r} must match {_PATTERN_RE.pattern}")
        return value

    @field_validator("modules")
    @classmethod
    def validate_modules(cls, value: list[str]) -> list[str]:
        """Reject module command fragments."""
        for module in value:
            if not _MODULE_RE.fullmatch(module):
                raise ValueError(f"module {module!r} must match {_MODULE_RE.pattern}")
        return value

    @field_validator(
        "remote_work_root",
        "scratch_root",
        "container_image",
        "model_dir",
        "database_dir",
    )
    @classmethod
    def validate_remote_paths(cls, value: str) -> str:
        """Reject remote path fragments that would become shell syntax."""
        if _UNSAFE_PATH_CHARS.search(value):
            raise ValueError(f"{value!r} contains unsafe shell characters")
        return value

    @field_validator("apptainer_args", "af3_command")
    @classmethod
    def validate_arg_arrays(cls, value: list[str]) -> list[str]:
        """Keep command fragments as argument arrays and reject empty items."""
        if not value or any(not item.strip() for item in value):
            raise ValueError("command argument arrays must not be empty")
        return value

    @model_validator(mode="after")
    def validate_af3_shape(self) -> HpcProfile:
        """Reject fields that are ambiguous for the AF3 v1 runner."""
        if (self.ssh_user is None) != (self.ssh_host is None):
            raise ValueError("ssh_user and ssh_host must be provided together")
        if self.ssh_user and "@" in self.ssh_user:
            raise ValueError("ssh_user must not contain @; use ssh_target for user@host")
        if self.ssh_host and "@" in self.ssh_host:
            raise ValueError("ssh_host must not contain @")
        if self.cpus_per_gpu is not None:
            raise ValueError(
                "cpus_per_gpu is not supported for the AF3 HPC runner; use cpus_per_task"
            )
        if "preempt" in self.partition and not self.preempt_policy_acknowledged:
            raise ValueError(
                "preempt partitions require preempt_policy_acknowledged: true "
                "because jobs can be killed"
            )
        if self.requeue and not self.preempt_policy_acknowledged:
            raise ValueError("requeue requires explicit preempt_policy_acknowledged: true")
        return self

    @property
    def resolved_ssh_target(self) -> str:
        """Return the SSH alias or user@host target FoldForge should execute."""
        if self.ssh_alias:
            return self.ssh_alias
        if self.ssh_user and self.ssh_host:
            return f"{self.ssh_user}@{self.ssh_host}"
        return self.ssh_target

    @property
    def resolved_gpu_type(self) -> str | None:
        """Return the explicit or GRES-derived GPU type."""
        if self.gpu_type:
            return self.gpu_type
        parts = self.gres.split(":")
        if len(parts) == 3:
            return parts[1]
        return None

    @property
    def gpu_vram_warning(self) -> str | None:
        """Return a warning when the requested G2 GPU is likely small for AF3."""
        gpu_type = self.resolved_gpu_type
        if gpu_type is None:
            return (
                "generic gpu:1 request does not pin an AF3-friendly GPU type; "
                "nvidia_h100_nvl is recommended"
            )
        vram = GPU_VRAM_GB.get(gpu_type)
        if vram is None:
            return f"{gpu_type}: unknown G2 GPU VRAM; nvidia_h100_nvl is recommended for AF3"
        if vram < 40:
            return f"{gpu_type}: about {vram}GB VRAM; AF3 may OOM on non-trivial jobs"
        return None

    def require_concrete_paths(self) -> None:
        """Reject example placeholder paths before prepare/doctor/submit."""
        for field_name in ("remote_work_root", "container_image", "model_dir", "database_dir"):
            value = getattr(self, field_name)
            if _PLACEHOLDER_RE.search(value):
                raise ExportError(f"profile {field_name} still contains a placeholder: {value}")

    def redacted_snapshot(self) -> dict[str, Any]:
        """Return the profile as non-secret data suitable for local artifacts."""
        return self.model_dump(mode="json")


class HpcProfileSet(BaseModel):
    """Named HPC profiles."""

    model_config = ConfigDict(extra="forbid")

    profiles: dict[str, HpcProfile]


def default_profile_path() -> Path:
    """Return the configured or default FoldForge HPC profile path."""
    configured = os.environ.get(PROFILE_ENV_VAR)
    if configured:
        return Path(configured).expanduser()
    return DEFAULT_PROFILE_PATH.expanduser()


def load_hpc_profiles(path: Path | None = None) -> HpcProfileSet:
    """Load user profiles, falling back to shipped example profiles."""
    profile_path = path or default_profile_path()
    payload = _builtin_payload()
    if profile_path.exists():
        try:
            loaded = yaml.safe_load(profile_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ExportError(f"{profile_path}: could not parse HPC profile YAML: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ExportError(f"{profile_path}: HPC profile file must be a mapping")
        builtin = payload.get("profiles", {})
        user_profiles = loaded.get("profiles", {})
        if not isinstance(user_profiles, dict):
            raise ExportError(f"{profile_path}: profiles must be a mapping")
        payload = {"profiles": {**builtin, **user_profiles}}
    try:
        return HpcProfileSet.model_validate(payload)
    except Exception as exc:
        raise ExportError(f"{profile_path}: invalid HPC profile configuration: {exc}") from exc


def builtin_profiles() -> HpcProfileSet:
    """Return shipped G2 example profiles."""
    return HpcProfileSet.model_validate(_builtin_payload())


def profile_snapshot_yaml(profile: HpcProfile) -> str:
    """Return redacted YAML for bundle review."""
    return yaml.safe_dump(
        profile.redacted_snapshot(),
        sort_keys=True,
        default_flow_style=False,
    )


def _builtin_payload() -> dict[str, Any]:
    base = {
        "ssh_target": "ganymede2",
        "ssh_alias": None,
        "ssh_user": None,
        "ssh_host": None,
        "ssh_control_path": "~/.foldforge/ssh/cm-%C",
        "ssh_control_persist": "30m",
        "remote_work_root": "/groups/<pi-name>/foldforge/runs",
        "scratch_root": "~/scratch",
        "nodes": 1,
        "ntasks": 1,
        "cpus_per_task": 8,
        "memory": "64G",
        "time": "08:00:00",
        "gres": "gpu:nvidia_h100_nvl:1",
        "gpu_type": "nvidia_h100_nvl",
        "gpus": 1,
        "account": None,
        "qos": None,
        "constraint": None,
        "reservation": None,
        "output_pattern": "logs/slurm-%x-%j.out",
        "error_pattern": "logs/slurm-%x-%j.err",
        "requeue": False,
        "preempt_policy_acknowledged": False,
        "keep_scratch_on_failure": False,
        "copy_partial_outputs_on_exit": True,
        "modules": ["apptainer"],
        "container_runtime": "apptainer",
        "container_image": "/groups/<pi-name>/containers/alphafold3.sif",
        "apptainer_args": ["--nv"],
        "model_dir": "/groups/<pi-name>/alphafold3/models",
        "database_dir": "/groups/<pi-name>/alphafold3/databases",
        "af3_command": ["python", "/app/alphafold/run_alphafold.py"],
    }
    return {
        "profiles": {
            "ganymede2": {**base, "partition": "gpu-preempt", "preempt_policy_acknowledged": True},
            "gpu-preempt-h100": {
                **base,
                "partition": "gpu-preempt",
                "preempt_policy_acknowledged": True,
            },
            "coskunuzer-h100": {**base, "partition": "coskunuzer"},
            "rotea-h100": {**base, "partition": "rotea"},
        }
    }
