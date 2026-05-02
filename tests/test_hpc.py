import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from foldfoundry.cli import app
from foldfoundry.errors import ExportError
from foldfoundry.hpc.bundle import (
    prepare_hpc_bundle,
    read_slurm_plan,
    verify_plan_manifest,
)
from foldfoundry.hpc.profiles import HpcProfile, builtin_profiles, load_hpc_profiles
from foldfoundry.hpc.slurm import render_sbatch_script
from foldfoundry.hpc.transport import (
    CommandResult,
    KeychainPasswordAuth,
    build_ssh_connect_command,
    cancel_submission,
    doctor_profile,
    fetch_submission,
    status_submission,
    submit_plan,
)
from foldfoundry.io.foldspec import load_fold_spec_document

FIXTURES = Path(__file__).parent / "fixtures"


class FakeRunner:
    def __init__(self, responses: dict[str, CommandResult] | None = None) -> None:
        self.responses = responses or {}
        self.commands: list[list[str]] = []
        self.environments: list[Mapping[str, str] | None] = []

    def run(
        self,
        args: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
    ) -> CommandResult:
        command = list(args)
        self.commands.append(command)
        self.environments.append(env)
        joined = " ".join(command)
        for needle, response in self.responses.items():
            if needle in joined:
                return response
        return CommandResult(args=command, returncode=0, stdout="", stderr="")


def concrete_profile(**overrides: object) -> HpcProfile:
    data: dict[str, object] = {
        "ssh_target": "ganymede2",
        "remote_work_root": "/groups/pi/foldforge/runs",
        "scratch_root": "~/scratch",
        "partition": "coskunuzer",
        "nodes": 1,
        "ntasks": 1,
        "cpus_per_task": 8,
        "memory": "64G",
        "time": "08:00:00",
        "gres": "gpu:nvidia_h100_nvl:1",
        "gpu_type": "nvidia_h100_nvl",
        "modules": ["apptainer"],
        "container_runtime": "apptainer",
        "container_image": "/groups/pi/containers/alphafold3.sif",
        "apptainer_args": ["--nv"],
        "model_dir": "/groups/pi/alphafold3/models",
        "database_dir": "/groups/pi/alphafold3/databases",
        "af3_command": ["python", "/app/alphafold/run_alphafold.py"],
    }
    data.update(overrides)
    return HpcProfile.model_validate(data)


def prepare_bundle(tmp_path: Path, profile: HpcProfile | None = None) -> Path:
    spec_path = FIXTURES / "simple_protein.yaml"
    spec = load_fold_spec_document(spec_path)
    bundle = prepare_hpc_bundle(
        spec,
        source_job=spec_path,
        profile_name="coskunuzer-h100",
        profile=profile or concrete_profile(),
        output_dir=tmp_path / "g2",
        backend="alphafold3",
    )
    return bundle.plan_json


def test_shipped_profiles_include_g2_examples() -> None:
    profiles = builtin_profiles().profiles

    assert {"ganymede2", "coskunuzer-h100", "rotea-h100", "gpu-preempt-h100"} <= set(profiles)
    assert profiles["coskunuzer-h100"].gres == "gpu:nvidia_h100_nvl:1"
    assert profiles["coskunuzer-h100"].memory == "64G"
    assert profiles["coskunuzer-h100"].time == "08:00:00"


def test_profile_validation_rejects_shell_fragments_and_cpus_per_gpu() -> None:
    with pytest.raises(ValueError, match="partition"):
        concrete_profile(partition="gpu;rm")
    with pytest.raises(ValueError, match="module"):
        concrete_profile(modules=["apptainer;rm"])
    with pytest.raises(ValueError, match="cpus_per_gpu"):
        concrete_profile(cpus_per_gpu=8)


def test_profile_accepts_explicit_ssh_target_and_builds_interactive_connect() -> None:
    target_profile = concrete_profile(ssh_target="jjg130230@ganymede2.utdallas.edu")
    assert target_profile.resolved_ssh_target == "jjg130230@ganymede2.utdallas.edu"

    split_profile = concrete_profile(
        ssh_user="jjg130230",
        ssh_host="ganymede2.utdallas.edu",
    )
    command = build_ssh_connect_command(split_profile)

    assert split_profile.resolved_ssh_target == "jjg130230@ganymede2.utdallas.edu"
    assert "BatchMode=yes" not in command
    assert command[-2:] == ["jjg130230@ganymede2.utdallas.edu", "true"]
    assert any("ControlMaster=auto" in arg for arg in command)


def test_preempt_partition_requires_explicit_acknowledgement() -> None:
    with pytest.raises(ValueError, match="preempt"):
        concrete_profile(partition="gpu-preempt", preempt_policy_acknowledged=False)

    profile = concrete_profile(partition="gpu-preempt", preempt_policy_acknowledged=True)
    assert profile.requeue is False


def test_prepare_writes_hashed_review_bundle_and_script_rules(tmp_path: Path) -> None:
    plan_path = prepare_bundle(tmp_path)
    plan = read_slurm_plan(plan_path)
    bundle_dir = Path(plan["local_bundle_dir"])
    sbatch = (bundle_dir / "job.sbatch").read_text(encoding="utf-8")

    assert (bundle_dir / "input.json").exists()
    assert (bundle_dir / "README.md").exists()
    assert (bundle_dir / "profile_snapshot.redacted.yaml").exists()
    assert (bundle_dir / "manifest.sha256").exists()
    assert verify_plan_manifest(plan_path)["job.sbatch"] == plan["sbatch_sha256"]
    assert (
        "#SBATCH --output=/groups/pi/foldforge/runs/simple_protein/logs/slurm-%x-%j.out" in sbatch
    )
    assert 'SCRATCH_JOB_DIR="$(mktemp -d "${SCRATCH_ROOT}/foldforge-' in sbatch
    assert "trap 'cleanup $?' EXIT" in sbatch
    assert 'rm -rf "${SCRATCH_JOB_DIR}"' in sbatch
    assert '== "${SCRATCH_ROOT}"/foldforge-*' in sbatch
    assert "apptainer exec --nv" in sbatch
    assert "/groups/pi/alphafold3/models:/models:ro" in sbatch
    assert "/groups/pi/alphafold3/databases:/databases:ro" in sbatch
    assert 'rsync -a "${REMOTE_WORK_DIR}/input.json"' in sbatch
    assert "rsync" not in "\n".join(
        line
        for line in sbatch.splitlines()
        if "alphafold3/databases" in line or "alphafold3/models" in line
    )


def test_manifest_verification_detects_review_bundle_tampering(tmp_path: Path) -> None:
    plan_path = prepare_bundle(tmp_path)
    plan = read_slurm_plan(plan_path)
    sbatch = Path(plan["local_bundle_dir"]) / "job.sbatch"
    sbatch.write_text(sbatch.read_text(encoding="utf-8") + "\n# tamper\n", encoding="utf-8")

    with pytest.raises(ExportError, match=r"job\.sbatch"):
        verify_plan_manifest(plan_path)


def test_submit_refuses_duplicate_and_resubmit_uses_sbatch_parsable(tmp_path: Path) -> None:
    plan_path = prepare_bundle(tmp_path)
    runner = FakeRunner(
        {
            "sbatch --parsable": CommandResult(
                args=[],
                returncode=0,
                stdout="12345;ganymede2\n",
                stderr="",
            )
        }
    )

    result = submit_plan(plan_path, runner=runner)

    assert result.job_id == "12345"
    assert any("sbatch --parsable job.sbatch" in " ".join(command) for command in runner.commands)
    assert any(command[:2] == ["rsync", "-a"] for command in runner.commands)
    assert all("--delete" not in command for command in runner.commands)
    with pytest.raises(ExportError, match="already submitted"):
        submit_plan(plan_path, runner=runner)

    resubmitted = submit_plan(plan_path, resubmit=True, runner=runner)
    assert resubmitted.job_id == "12345"


def test_testing_keychain_password_auth_uses_askpass_without_batch_mode(tmp_path: Path) -> None:
    plan_path = prepare_bundle(tmp_path)
    runner = FakeRunner(
        {
            "sbatch --parsable": CommandResult(
                args=[],
                returncode=0,
                stdout="12345;ganymede2\n",
                stderr="",
            )
        }
    )

    submit_plan(
        plan_path,
        runner=runner,
        password_auth=KeychainPasswordAuth(
            service="foldforge-g2-ssh",
            account="jjg130230",
        ),
    )

    ssh_commands = [command for command in runner.commands if command and command[0] == "ssh"]
    assert ssh_commands
    assert all("BatchMode=yes" not in command for command in ssh_commands)
    assert all("NumberOfPasswordPrompts=1" in command for command in ssh_commands)
    rsync_command = next(command for command in runner.commands if command[:2] == ["rsync", "-a"])
    assert "BatchMode=yes" not in rsync_command
    assert "NumberOfPasswordPrompts=1" in " ".join(rsync_command)
    auth_env = next(env for env in runner.environments if env and "SSH_ASKPASS" in env)
    assert auth_env["SSH_ASKPASS_REQUIRE"] == "force"
    assert "DISPLAY" in auth_env
    assert not Path(auth_env["SSH_ASKPASS"]).exists()


def test_status_falls_back_from_squeue_to_sacct(tmp_path: Path) -> None:
    plan_path = prepare_bundle(tmp_path)
    submission = Path(read_slurm_plan(plan_path)["local_bundle_dir"]) / "slurm_submission.json"
    submission.write_text(
        json.dumps(
            {"ssh_target": "ganymede2", "job_id": "123", "remote_output_dir": "/remote/out"}
        ),
        encoding="utf-8",
    )
    runner = FakeRunner(
        {
            "squeue": CommandResult(args=[], returncode=0, stdout="", stderr=""),
            "sacct": CommandResult(
                args=[],
                returncode=0,
                stdout="123|COMPLETED|0:0|00:02:00|1G\n",
                stderr="",
            ),
        }
    )

    result = status_submission(submission, runner=runner)

    assert result.source == "sacct"
    assert "COMPLETED" in result.output


def test_fetch_is_additive_and_cancel_records_result(tmp_path: Path) -> None:
    submission = tmp_path / "slurm_submission.json"
    submission.write_text(
        json.dumps(
            {
                "ssh_target": "ganymede2",
                "job_id": "123",
                "remote_output_dir": "/groups/pi/foldforge/runs/simple/outputs",
            }
        ),
        encoding="utf-8",
    )
    runner = FakeRunner()

    fetch_submission(submission, output_dir=tmp_path / "results", runner=runner)
    cancel_submission(submission, runner=runner)

    assert any(command[0] == "rsync" and "--delete" not in command for command in runner.commands)
    assert any("scancel 123" in " ".join(command) for command in runner.commands)
    assert json.loads(submission.read_text(encoding="utf-8"))["cancelled_at"]


def test_doctor_parses_partition_warnings_and_runs_quota_checks() -> None:
    profile = concrete_profile(account="wrongacct")
    runner = FakeRunner(
        {
            "scontrol show partition": CommandResult(
                args=[],
                returncode=0,
                stdout=(
                    "PartitionName=coskunuzer MaxTime=01:00:00 "
                    "TRES=cpu=64,gres/gpu:nvidia_geforce_rtx_3090=2 AllowAccounts=rightacct\n"
                ),
                stderr="",
            )
        }
    )

    result = doctor_profile(profile, runner=runner)

    assert result.ok
    assert any("exceeds partition MaxTime" in warning for warning in result.warnings)
    assert any("not found in partition TRES" in warning for warning in result.warnings)
    assert any("account wrongacct" in warning for warning in result.warnings)
    assert any("mfsgetquota -H ~" in " ".join(command) for command in runner.commands)
    assert any(
        'mfsgetquota -H "${HOME}/scratch"' in " ".join(command) for command in runner.commands
    )


def test_cli_hpc_prepare_is_local_and_writes_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile_file = tmp_path / "profiles.yaml"
    profile_file.write_text(
        """
profiles:
  test-g2:
    ssh_target: ganymede2
    remote_work_root: /groups/pi/foldforge/runs
    scratch_root: ~/scratch
    partition: coskunuzer
    container_image: /groups/pi/containers/alphafold3.sif
    model_dir: /groups/pi/alphafold3/models
    database_dir: /groups/pi/alphafold3/databases
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("FOLDFORGE_HPC_PROFILE_PATH", str(profile_file))
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "hpc",
            "prepare",
            str(FIXTURES / "simple_protein.yaml"),
            "--profile",
            "test-g2",
            "--out-dir",
            str(tmp_path / "bundle"),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "prepared FoldForge G2 bundle" in result.output
    assert (tmp_path / "bundle" / "manifest.sha256").exists()
    assert (tmp_path / "bundle" / "slurm_plan.json").exists()


def test_cli_hpc_list_and_inspect_profiles(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FOLDFORGE_HPC_PROFILE_PATH", str(tmp_path / "missing.yaml"))
    runner = CliRunner()

    listed = runner.invoke(app, ["hpc", "list-profiles"])
    inspected = runner.invoke(app, ["hpc", "inspect", "coskunuzer-h100"])

    assert listed.exit_code == 0
    assert "gpu-preempt-h100" in listed.output
    assert inspected.exit_code == 0
    assert "partition: coskunuzer" in inspected.output


def test_cli_password_auth_requires_keychain_account_when_profile_has_alias(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    profile_file = tmp_path / "profiles.yaml"
    profile_file.write_text(
        """
profiles:
  test-g2:
    ssh_target: ganymede2
    remote_work_root: /groups/pi/foldforge/runs
    scratch_root: ~/scratch
    partition: coskunuzer
    container_image: /groups/pi/containers/alphafold3.sif
    model_dir: /groups/pi/alphafold3/models
    database_dir: /groups/pi/alphafold3/databases
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("FOLDFORGE_HPC_PROFILE_PATH", str(profile_file))
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "hpc",
            "doctor",
            "--profile",
            "test-g2",
            "--allow-password-auth-for-testing",
        ],
    )

    assert result.exit_code == 2
    assert "--keychain-account" in result.output


def test_user_profile_file_overrides_builtins(tmp_path: Path) -> None:
    profile_file = tmp_path / "hpc-profiles.yaml"
    profile_file.write_text(
        """
profiles:
  coskunuzer-h100:
    ssh_target: custom-g2
    remote_work_root: /groups/pi/custom/runs
    scratch_root: ~/scratch
    partition: coskunuzer
    container_image: /groups/pi/containers/alphafold3.sif
    model_dir: /groups/pi/alphafold3/models
    database_dir: /groups/pi/alphafold3/databases
""",
        encoding="utf-8",
    )

    assert load_hpc_profiles(profile_file).profiles["coskunuzer-h100"].ssh_target == "custom-g2"


def test_rendered_sbatch_honors_failure_cleanup_matrix() -> None:
    script = render_sbatch_script(
        concrete_profile(copy_partial_outputs_on_exit=False, keep_scratch_on_failure=True),
        job_name="safe_name",
        remote_work_dir="/groups/pi/foldforge/runs/safe_name",
    )

    assert "COPY_PARTIAL_OUTPUTS_ON_EXIT=0" in script
    assert "KEEP_SCRATCH_ON_FAILURE=1" in script
    assert "partial output copy disabled" in script
    assert "preserving scratch directory after failure" in script
