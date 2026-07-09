"""Integration-style CLI tests."""

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

import foldfoundry.cli as cli_module
import foldfoundry.launcher as launcher_module
from foldfoundry.cli import app
from foldfoundry.resolvers import MultiSourceResult

EXAMPLES = Path(__file__).parents[1] / "examples"
FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOTS = Path(__file__).parent / "snapshots"


def test_validate_succeeds_on_valid_yaml() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["validate", str(FIXTURES / "simple_protein.yaml")])

    assert result.exit_code == 0
    assert "valid FoldForge FoldSpec" in result.output


def test_cli_version_reports_project_version() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.output.startswith("foldfoundry ")


def test_validate_fails_on_invalid_yaml() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["validate", str(FIXTURES / "invalid_duplicate_ids.yaml")])

    assert result.exit_code == 1
    assert "validation error" in result.output
    assert "entity IDs must be unique" in result.output


def test_doctor_succeeds_when_no_hidden_pth_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    monkeypatch.setattr(cli_module, "_is_hidden_file", lambda path: False)
    site_packages = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    site_packages.mkdir(parents=True)
    (site_packages / "__editable__.foldfoundry-0.1.1.pth").write_text(
        str(tmp_path / "src"),
        encoding="utf-8",
    )

    result = runner.invoke(app, ["doctor", "--project-root", str(tmp_path)])

    assert result.exit_code == 0
    assert "no hidden .pth files" in result.output
    assert "uv run foldfoundry" in result.output


def test_doctor_reports_hidden_pth_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    site_packages = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    site_packages.mkdir(parents=True)
    hidden_pth = site_packages / "__editable__.foldfoundry-0.1.1.pth"
    hidden_pth.write_text(str(tmp_path / "src"), encoding="utf-8")
    monkeypatch.setattr(cli_module, "_is_hidden_file", lambda path: path == hidden_pth)
    monkeypatch.setattr(cli_module, "_active_site_packages_roots", lambda: {site_packages})
    monkeypatch.setattr(cli_module, "_supports_hidden_pth_repair", lambda: True)

    result = runner.invoke(app, ["doctor", "--project-root", str(tmp_path)])

    assert result.exit_code == 1
    assert "hidden .pth files detected" in result.output
    assert "FoldFoundry-related" in result.output
    assert "repairable" in result.output
    assert str(hidden_pth) in result.output
    assert "doctor --fix" in result.output


def test_doctor_fix_repairs_only_foldfoundry_related_hidden_pth(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    site_packages = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    site_packages.mkdir(parents=True)
    related_pth = site_packages / "__editable__.foldfoundry-0.1.1.pth"
    related_pth.write_text(str(tmp_path / "src"), encoding="utf-8")
    unrelated_pth = site_packages / "unrelated-startup-hook.pth"
    unrelated_pth.write_text("/tmp/some-other-project/src", encoding="utf-8")
    hidden_paths = {related_pth, unrelated_pth}
    repaired_paths: list[Path] = []

    monkeypatch.setattr(cli_module, "_is_hidden_file", lambda path: path in hidden_paths)
    monkeypatch.setattr(cli_module, "_active_site_packages_roots", lambda: {site_packages})
    monkeypatch.setattr(cli_module, "_supports_hidden_pth_repair", lambda: True)
    monkeypatch.setattr(cli_module, "clear_hidden_pth_flag", repaired_paths.append)

    result = runner.invoke(app, ["doctor", "--project-root", str(tmp_path), "--fix"])

    assert result.exit_code == 0
    assert repaired_paths == [related_pth]
    assert "repaired hidden FoldFoundry .pth" in result.output
    assert "skipped unrelated hidden .pth" in result.output
    assert str(unrelated_pth) in result.output


def test_doctor_fix_reports_unrelated_hidden_pth_without_repair(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    site_packages = tmp_path / ".venv" / "lib" / "python3.12" / "site-packages"
    site_packages.mkdir(parents=True)
    unrelated_pth = site_packages / "unrelated-startup-hook.pth"
    unrelated_pth.write_text("/tmp/some-other-project/src", encoding="utf-8")
    repaired_paths: list[Path] = []

    monkeypatch.setattr(cli_module, "_is_hidden_file", lambda path: path == unrelated_pth)
    monkeypatch.setattr(cli_module, "_active_site_packages_roots", lambda: {site_packages})
    monkeypatch.setattr(cli_module, "_supports_hidden_pth_repair", lambda: True)
    monkeypatch.setattr(cli_module, "clear_hidden_pth_flag", repaired_paths.append)

    result = runner.invoke(app, ["doctor", "--project-root", str(tmp_path), "--fix"])

    assert result.exit_code == 0
    assert repaired_paths == []
    assert "unrelated" in result.output
    assert "no FoldFoundry-related hidden .pth files need repair" in result.output


def test_foldforge_launcher_no_args_opens_gui(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[bool] = []

    def fake_launch_gui() -> bool:
        opened.append(True)
        return True

    monkeypatch.setattr(launcher_module, "_launch_gui", fake_launch_gui)

    launcher_module.main([])

    assert opened == [True]


def test_foldforge_launcher_no_args_falls_back_to_interactive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[bool] = []

    def fake_interactive() -> None:
        opened.append(True)

    monkeypatch.setattr(launcher_module, "_launch_gui", lambda: False)
    monkeypatch.setattr(cli_module, "interactive_command", fake_interactive)

    launcher_module.main([])

    assert opened == [True]


def test_foldforge_launcher_forwards_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        launcher_module.main(["--help"])

    assert exc_info.value.code == 0
    assert "FoldForge prepares" in capsys.readouterr().out


def test_prompt_helper_passes_guidance_without_changing_value() -> None:
    class FakePrompt:
        def execute(self) -> str:
            return "selected"

    captured: dict[str, Any] = {}

    class FakeInquirer:
        def select(self, **kwargs: Any) -> FakePrompt:
            captured.update(kwargs)
            return FakePrompt()

    value = cli_module._prompt_select(
        FakeInquirer(),
        message="Pick one:",
        choices=["selected"],
        default="selected",
        instruction="Short guidance.",
        long_instruction="Longer guidance.",
    )

    assert value == "selected"
    assert captured["message"] == "Pick one:"
    assert captured["choices"] == ["selected"]
    assert captured["default"] == "selected"
    assert captured["instruction"] == "Short guidance."
    assert captured["long_instruction"] == "Longer guidance."


def test_guided_build_export_defaults_strip_foldspec_suffix(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    downloads = tmp_path / "home" / "Downloads"

    assert cli_module._default_alphafold_server_json_path(
        tmp_path / "qbeta_zher2.foldspec.json"
    ) == (downloads / "qbeta_zher2.afserver.json")
    assert cli_module._default_af3_json_path(tmp_path / "qbeta_zher2.foldspec.json") == (
        tmp_path / "qbeta_zher2.af3.json"
    )
    assert cli_module._default_alphafold_server_json_path(tmp_path / "job.json") == (
        downloads / "job.afserver.json"
    )


def test_guided_post_build_exports_server_json_with_consistent_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    spec = cli_module.build_fold_spec(
        "qbeta zher2",
        [cli_module.FastaRecord(id="A", description="A", sequence="MKT")],
    ).spec
    foldspec_path = tmp_path / "qbeta_zher2.foldspec.json"
    calls: list[tuple[Path, bool]] = []

    class FakePrompt:
        def __init__(self, value: object) -> None:
            self.value = value

        def execute(self) -> object:
            return self.value

    class FakeInquirer:
        def __init__(self) -> None:
            self.selects = [
                cli_module.POST_BUILD_EXPORT_SERVER,
                cli_module.POST_BUILD_EXIT,
            ]
            self.texts = [""]
            self.confirms = [True]

        def select(self, **kwargs: Any) -> FakePrompt:
            return FakePrompt(self.selects.pop(0))

        def text(self, **kwargs: Any) -> FakePrompt:
            return FakePrompt(self.texts.pop(0))

        def confirm(self, **kwargs: Any) -> FakePrompt:
            return FakePrompt(self.confirms.pop(0))

    def fake_write_server_json(
        spec: object,
        out: Path,
        *,
        force: bool,
        allow_auto_sequence: bool = False,
    ) -> None:
        calls.append((out, force))

    monkeypatch.setattr(cli_module, "write_alphafold_server_json", fake_write_server_json)

    keep_running = cli_module._interactive_post_build_actions(
        FakeInquirer(),
        spec=spec,
        foldspec_path=foldspec_path,
    )

    assert keep_running is False
    assert calls == [(tmp_path / "home" / "Downloads" / "qbeta_zher2.afserver.json", True)]


def test_guided_post_build_submit_prepares_manual_upload_without_rerun(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    spec = cli_module.build_fold_spec(
        "qbeta zher2",
        [cli_module.FastaRecord(id="A", description="A", sequence="MKT")],
    ).spec
    foldspec_path = tmp_path / "qbeta_zher2.foldspec.json"
    prepared: dict[str, object] = {}

    class FakePrompt:
        def __init__(self, value: object) -> None:
            self.value = value

        def execute(self) -> object:
            return self.value

    class FakeInquirer:
        def __init__(self) -> None:
            self.selects = [
                cli_module.POST_BUILD_SUBMIT_SERVER,
                cli_module.POST_BUILD_EXIT,
            ]
            self.texts = [""]
            self.confirms = [True]

        def select(self, **kwargs: Any) -> FakePrompt:
            return FakePrompt(self.selects.pop(0))

        def text(self, **kwargs: Any) -> FakePrompt:
            return FakePrompt(self.texts.pop(0))

        def confirm(self, **kwargs: Any) -> FakePrompt:
            return FakePrompt(self.confirms.pop(0))

    session = cli_module.SubmitSession(
        output_dir=tmp_path / "runs" / "qbeta_zher2" / "alphafold_server",
        job_name="qbeta_zher2",
        upload_json=tmp_path / "upload.json",
        events_jsonl=tmp_path / "events.jsonl",
        downloads_dir=tmp_path / "downloads",
        profile_dir=tmp_path / "profile",
        profile_directory="Default",
        browser="chrome",
        url="https://alphafoldserver.com/",
        cdp_port=9222,
        cdp_endpoint="http://127.0.0.1:9222",
        timeout_seconds=1.0,
        poll_interval_seconds=1.0,
        browser_command=[],
        login_browser_command=[],
        login_prompt="login",
    )

    def fake_prepare_submit_session(*args: object, **kwargs: object) -> cli_module.SubmitSession:
        prepared.update(kwargs)
        return session

    monkeypatch.setattr(cli_module, "prepare_manual_submit_session", fake_prepare_submit_session)

    keep_running = cli_module._interactive_post_build_actions(
        FakeInquirer(),
        spec=spec,
        foldspec_path=foldspec_path,
    )

    assert keep_running is False
    assert prepared["source_job"] == foldspec_path
    assert prepared["output_dir"] == tmp_path / "home" / "Downloads"


def test_vault_inspect_detects_dummy_login_site() -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "vault",
            "inspect",
            str(FIXTURES / "dummy_login_site.html"),
            "--url",
            "https://dummy.test/login",
        ],
    )

    assert result.exit_code == 0
    assert "1. https://dummy.test form[0]" in result.output
    assert "username: #login-email" in result.output
    assert "password: #login-password" in result.output


def test_export_writes_deterministic_json(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "input.json"

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "alphafold3",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 0
    assert out.read_text(encoding="utf-8") == (SNAPSHOTS / "simple_protein_af3.json").read_text(
        encoding="utf-8"
    )


def test_export_fails_on_backend_mismatch(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "input.json"

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "colabfold",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 1
    assert "does not match YAML backend" in result.output


def test_export_fails_when_output_exists(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "input.json"
    out.write_text("{}", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "alphafold3",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 2
    assert "file exists" in result.output


def test_export_force_overwrites_existing_output(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "input.json"
    out.write_text("{}", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "alphafold3",
            "--out",
            str(out),
            "--force",
        ],
    )

    assert result.exit_code == 0
    assert json.loads(out.read_text(encoding="utf-8"))["dialect"] == "alphafold3"


def test_build_preview_export_and_submit_json_dry_run_pipeline(tmp_path: Path) -> None:
    runner = CliRunner()
    fasta = tmp_path / "seq.fasta"
    fasta.write_text(">affibody\nMKTACDEFGHIK\n", encoding="utf-8")
    foldspec = tmp_path / "job.foldspec.json"
    upload_json = tmp_path / "alphafold_server.json"
    submit_dir = tmp_path / "submit"

    build_result = runner.invoke(
        app,
        [
            "build",
            "affibody structure",
            "--fasta",
            str(fasta),
            "--out",
            str(foldspec),
        ],
    )

    assert build_result.exit_code == 0
    assert foldspec.exists()

    preview_result = runner.invoke(app, ["preview", str(foldspec)])

    assert preview_result.exit_code == 0
    assert "Chains:" in preview_result.output
    assert "A: protein, 12 aa" in preview_result.output

    export_result = runner.invoke(
        app,
        [
            "export",
            str(foldspec),
            "--backend",
            "alphafoldserver",
            "--out",
            str(upload_json),
        ],
    )

    assert export_result.exit_code == 0
    assert json.loads(upload_json.read_text(encoding="utf-8"))[0]["dialect"] == "alphafoldserver"

    submit_result = runner.invoke(
        app,
        [
            "submit",
            str(upload_json),
            "--out-dir",
            str(submit_dir),
            "--dry-run",
        ],
    )

    assert submit_result.exit_code == 0
    assert (submit_dir / "alphafold_server.json").exists()
    assert "prepared AlphaFold Server manual upload" in submit_result.output


def test_build_supports_repeated_named_fasta_and_explicit_fusion(tmp_path: Path) -> None:
    runner = CliRunner()
    affibody = tmp_path / "affibody.fasta"
    cargo = tmp_path / "cargo.fasta"
    affibody.write_text(">ignored\nMKT\n", encoding="utf-8")
    cargo.write_text(">ignored\nACD\n", encoding="utf-8")
    foldspec = tmp_path / "fusion.foldspec.json"

    result = runner.invoke(
        app,
        [
            "build",
            "fuse these",
            "--fasta",
            f"AFFIBODY={affibody}",
            "--fasta",
            f"CARGO={cargo}",
            "--assembly",
            "fusion",
            "--linker",
            "GGGGSx2",
            "--out",
            str(foldspec),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(foldspec.read_text(encoding="utf-8"))
    assert [entry["id"] for entry in payload["sequence_registry"]] == [
        "SEQ_AFFIBODY",
        "SEQ_CARGO",
    ]
    assert payload["assembly"] == "fusion"


def test_build_fusion_requires_linker_or_allow_defaults(tmp_path: Path) -> None:
    runner = CliRunner()
    first = tmp_path / "first.fasta"
    second = tmp_path / "second.fasta"
    first.write_text(">first\nMKT\n", encoding="utf-8")
    second.write_text(">second\nACD\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "build",
            "first fused to second",
            "--fasta",
            str(first),
            "--fasta",
            str(second),
            "--out",
            str(tmp_path / "job.foldspec.json"),
        ],
    )

    assert result.exit_code == 2
    assert "--linker or --allow-defaults" in result.output

    defaulted = runner.invoke(
        app,
        [
            "build",
            "first fused to second",
            "--fasta",
            str(first),
            "--fasta",
            str(second),
            "--allow-defaults",
            "--out",
            str(tmp_path / "defaulted.foldspec.json"),
        ],
    )

    assert defaulted.exit_code == 0


def test_build_can_explicitly_resolve_named_sequences(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolved_queries: list[str] = []

    class FakeMultiSourceResolver:
        def __init__(
            self,
            resolvers: object | None = None,
            *,
            ignore_config_errors: bool = True,
        ) -> None:
            self.resolvers = resolvers
            self.ignore_config_errors = ignore_config_errors

        def resolve(
            self,
            query: str,
            *,
            sources: tuple[str, ...],
            limit_per_source: int = 5,
        ) -> MultiSourceResult:
            resolved_queries.append(query)
            return MultiSourceResult(
                candidates=[
                    cli_module.ResolvedSequenceCandidate(
                        id=query.upper().replace(" ", "_"),
                        name=query,
                        sequence="MKT",
                        source="mock",
                        source_url="https://example.test/sequence",
                    )
                ],
            )

    monkeypatch.setattr(cli_module, "MultiSourceResolver", FakeMultiSourceResolver)
    out = tmp_path / "resolved.foldspec.json"
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "build",
            "qbeta coat protein fused to an anti-her2 affibody",
            "--resolve",
            "--allow-defaults",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 0
    assert resolved_queries == ["qbeta coat protein", "anti her2 affibody"]
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert [entry["source"] for entry in payload["sequence_registry"]] == [
        "resolved",
        "resolved",
    ]


def test_build_uses_selected_resolved_candidates_json(tmp_path: Path) -> None:
    selection = tmp_path / "selected.json"
    selection.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "query": "estat 6",
                        "candidate": {
                            "id": "ESX_A",
                            "name": "ESAT-6",
                            "sequence": "MKT",
                            "source": "uniprot",
                            "source_url": "https://example.test/esat6",
                            "organism": "Mycobacterium tuberculosis",
                            "reviewed": True,
                        },
                    },
                    {
                        "query": "qbeta coat protein",
                        "candidate": {
                            "id": "QBE_CP",
                            "name": "Qbeta coat protein",
                            "sequence": "ACD",
                            "source": "rcsb",
                            "source_url": "https://example.test/qbeta",
                        },
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "selected.foldspec.json"
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "build",
            "estat-6 fused to qbeta coat protein",
            "--resolved-candidates",
            str(selection),
            "--allow-defaults",
            "--out",
            str(out),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert [entry["id"] for entry in payload["sequence_registry"]] == [
        "SEQ_ESX_A",
        "SEQ_QBE_CP",
    ]
    assert [entry["source"] for entry in payload["sequence_registry"]] == [
        "resolved",
        "resolved",
    ]


def test_benchmark_mock_json_writes_override_log(tmp_path: Path) -> None:
    runner = CliRunner()
    request = tmp_path / "request.txt"
    fasta = tmp_path / "seq.fasta"
    log = tmp_path / "benchmark.jsonl"
    request.write_text("model this sequence\n", encoding="utf-8")
    fasta.write_text(">seq\nMKT\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "benchmark",
            str(request),
            "--fasta",
            str(fasta),
            "--mock",
            "--json",
            "--benchmark-log",
            str(log),
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["selected"] in {"deepseek", "gpt_nano"}
    assert log.exists()


def test_benchmark_defaults_to_mock_without_provider_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingDeepSeekAdapter:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("real DeepSeek adapter should not be constructed")

    class FailingGPTAdapter:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            raise AssertionError("real GPT adapter should not be constructed")

    monkeypatch.setattr(cli_module, "DeepSeekParserAdapter", FailingDeepSeekAdapter)
    monkeypatch.setattr(cli_module, "GPTNanoParserAdapter", FailingGPTAdapter)
    runner = CliRunner()
    request = tmp_path / "request.txt"
    fasta = tmp_path / "seq.fasta"
    request.write_text("model this sequence\n", encoding="utf-8")
    fasta.write_text(">seq\nMKT\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "benchmark",
            str(request),
            "--fasta",
            str(fasta),
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["candidates"]["deepseek"]["model"] == "deepseek-mock"
    assert payload["candidates"]["gpt_nano"]["model"] == "gpt_nano-mock"


def test_benchmark_providers_without_live_requires_explicit_choice(tmp_path: Path) -> None:
    runner = CliRunner()
    request = tmp_path / "request.txt"
    fasta = tmp_path / "seq.fasta"
    request.write_text("model this sequence\n", encoding="utf-8")
    fasta.write_text(">seq\nMKT\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "benchmark",
            str(request),
            "--fasta",
            str(fasta),
            "--providers",
            "deepseek,gpt_nano",
        ],
    )

    assert result.exit_code == 2
    assert "Provider selection requested real providers" in result.output
    assert "Use --mock for mock benchmarking" in result.output


def test_benchmark_mock_and_live_are_mutually_exclusive(tmp_path: Path) -> None:
    runner = CliRunner()
    request = tmp_path / "request.txt"
    fasta = tmp_path / "seq.fasta"
    request.write_text("model this sequence\n", encoding="utf-8")
    fasta.write_text(">seq\nMKT\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "benchmark",
            str(request),
            "--fasta",
            str(fasta),
            "--mock",
            "--live",
        ],
    )

    assert result.exit_code == 2
    assert "--mock and --live are mutually exclusive" in result.output


def test_benchmark_live_missing_key_fails_before_log_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_module, "provider_api_key", lambda provider: None)
    runner = CliRunner()
    request = tmp_path / "request.txt"
    fasta = tmp_path / "seq.fasta"
    log = tmp_path / "benchmark.jsonl"
    request.write_text("model this sequence\n", encoding="utf-8")
    fasta.write_text(">seq\nMKT\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "benchmark",
            str(request),
            "--fasta",
            str(fasta),
            "--providers",
            "deepseek",
            "--live",
            "--benchmark-log",
            str(log),
        ],
    )

    assert result.exit_code == 2
    assert "DEEPSEEK_API_KEY" in result.output
    assert "DeepSeek_API" in result.output
    assert not log.exists()


def test_benchmark_include_raw_model_output_redacts_sequence(tmp_path: Path) -> None:
    runner = CliRunner()
    request = tmp_path / "request.txt"
    fasta = tmp_path / "seq.fasta"
    log = tmp_path / "benchmark.jsonl"
    private_sequence = "MKTSECRET"
    request.write_text("model this sequence\n", encoding="utf-8")
    fasta.write_text(f">seq\n{private_sequence}\n", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "benchmark",
            str(request),
            "--fasta",
            str(fasta),
            "--mock",
            "--include-raw-model-output",
            "--benchmark-log",
            str(log),
        ],
    )

    assert result.exit_code == 0
    record = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    raw_output = record["candidates"]["deepseek"]["raw_model_output"]
    assert "[REDACTED_SEQUENCE]" in raw_output
    assert private_sequence not in raw_output


def test_registry_add_search_and_resolve_local_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    fasta = tmp_path / "nanobody.fasta"
    fasta.write_text(">nb\nMKT\n", encoding="utf-8")

    add_result = runner.invoke(
        app,
        [
            "registry",
            "add",
            "HER2 nanobody",
            "--fasta",
            str(fasta),
            "--alias",
            "anti her2 binder",
        ],
    )

    assert add_result.exit_code == 0
    assert "HER2_NANOBODY" in add_result.output

    search_result = runner.invoke(app, ["registry", "search", "anti her2 binder"])

    assert search_result.exit_code == 0
    assert "[local] HER2_NANOBODY" in search_result.output

    resolve_result = runner.invoke(
        app,
        ["resolve", "anti her2 binder", "--local-only"],
    )

    assert resolve_result.exit_code == 0
    assert "[local] HER2_NANOBODY" in resolve_result.output


def test_resolve_infer_terms_splits_structure_description(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolved_queries: list[str] = []

    class FakeMultiSourceResolver:
        def __init__(self, *, ignore_config_errors: bool = True) -> None:
            self.ignore_config_errors = ignore_config_errors

        def resolve(
            self,
            query: str,
            *,
            sources: tuple[str, ...],
            limit_per_source: int = 5,
        ) -> MultiSourceResult:
            resolved_queries.append(query)
            return MultiSourceResult(
                candidates=[
                    cli_module.ResolvedSequenceCandidate(
                        id=query.upper().replace(" ", "_"),
                        name=query,
                        sequence="MKT",
                        source="mock",
                        source_url="https://example.test/sequence",
                    )
                ],
            )

    monkeypatch.setattr(cli_module, "MultiSourceResolver", FakeMultiSourceResolver)
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "resolve",
            "qbeta coat protein fused to an anti-her2 affibody",
            "--infer-terms",
        ],
    )

    assert result.exit_code == 0
    assert resolved_queries == ["qbeta coat protein", "anti her2 affibody"]
    assert "Search term: qbeta coat protein" in result.output
    assert "Search term: anti her2 affibody" in result.output

    resolved_queries.clear()
    result = runner.invoke(
        app,
        [
            "resolve",
            "esat-6 fusion to qbeta coat protein",
            "--infer-terms",
        ],
    )

    assert result.exit_code == 0
    assert resolved_queries == ["esat 6", "qbeta coat protein"]
    assert "Search term: esat 6" in result.output
    assert "Search term: qbeta coat protein" in result.output


def test_resolve_json_outputs_structured_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeMultiSourceResolver:
        def __init__(self, *, ignore_config_errors: bool = True) -> None:
            self.ignore_config_errors = ignore_config_errors

        def resolve(
            self,
            query: str,
            *,
            sources: tuple[str, ...],
            limit_per_source: int = 5,
        ) -> MultiSourceResult:
            return MultiSourceResult(
                candidates=[
                    cli_module.ResolvedSequenceCandidate(
                        id=query.upper().replace(" ", "_"),
                        name=query,
                        sequence="MKT",
                        source="mock",
                        source_url="https://example.test/sequence",
                    )
                ],
                warnings=["mock warning"],
            )

    monkeypatch.setattr(cli_module, "MultiSourceResolver", FakeMultiSourceResolver)
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "resolve",
            "qbeta coat protein fused to an anti-her2 affibody",
            "--infer-terms",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert [search["term"] for search in payload["searches"]] == [
        "qbeta coat protein",
        "anti her2 affibody",
    ]
    assert payload["searches"][0]["warnings"] == ["mock warning"]
    assert payload["searches"][0]["candidates"][0]["sequence"] == "MKT"
    assert payload["searches"][0]["candidates"][0]["source_url"].startswith("https://")


def test_resolve_explicit_ncbi_reports_missing_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeMultiSourceResolver:
        def __init__(self, *, ignore_config_errors: bool = True) -> None:
            self.ignore_config_errors = ignore_config_errors

        def resolve(
            self,
            query: str,
            *,
            sources: tuple[str, ...],
            limit_per_source: int = 5,
        ) -> object:
            assert self.ignore_config_errors is False
            raise cli_module.ResolverConfigError("NCBI resolver requires NCBI_EMAIL")

    monkeypatch.setattr(cli_module, "MultiSourceResolver", FakeMultiSourceResolver)
    runner = CliRunner()

    result = runner.invoke(app, ["resolve", "HER2", "--sources", "ncbi"])

    assert result.exit_code == 2
    assert "NCBI_EMAIL" in result.output


def test_resolve_rejects_mock_and_live_together() -> None:
    runner = CliRunner()

    result = runner.invoke(app, ["resolve", "P04626", "--mock", "--live"])

    assert result.exit_code == 1
    assert "--mock and --live are mutually exclusive" in result.output


def test_split_search_terms_uses_semicolons() -> None:
    assert cli_module._split_search_terms("qbeta coat protein; her2 nanobody ; ") == [
        "qbeta coat protein",
        "her2 nanobody",
    ]


def test_interactive_public_sources_skip_unconfigured_ncbi(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli_module, "local_config_value", lambda names: None)

    sources = cli_module._interactive_public_sources()

    assert sources == ("local", "uniprot", "rcsb")
    assert "NCBI_EMAIL" in capsys.readouterr().err


def test_interactive_public_sources_keep_configured_ncbi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_module, "local_config_value", lambda names: "lab@example.edu")

    assert cli_module._interactive_public_sources() == cli_module.DEFAULT_SOURCE_ORDER


def test_interactive_resolve_splits_structure_description(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePrompt:
        def __init__(self, value: object) -> None:
            self.value = value

        def execute(self) -> object:
            return self.value

    class FakeInquirer:
        def __init__(self) -> None:
            self.texts = [
                "qbeta coat protein fused to an anti-her2 affibody",
                "5",
                "local,uniprot,ncbi,rcsb",
            ]
            self.selects = [cli_module.RESOLVE_INFERRED_TERMS]

        def text(self, **kwargs: Any) -> FakePrompt:
            return FakePrompt(self.texts.pop(0))

        def select(self, **kwargs: Any) -> FakePrompt:
            return FakePrompt(self.selects.pop(0))

    resolved_queries: list[str] = []

    class FakeMultiSourceResolver:
        def __init__(self, *, ignore_config_errors: bool = True) -> None:
            self.ignore_config_errors = ignore_config_errors

        def resolve(
            self,
            query: str,
            *,
            sources: tuple[str, ...],
            limit_per_source: int = 5,
        ) -> object:
            resolved_queries.append(query)
            return MultiSourceResult(
                candidates=[
                    cli_module.ResolvedSequenceCandidate(
                        id=query.upper().replace(" ", "_"),
                        name=query,
                        sequence="MKT",
                        source="mock",
                        source_url="https://example.test/sequence",
                    )
                ],
            )

    monkeypatch.setattr(cli_module, "MultiSourceResolver", FakeMultiSourceResolver)

    assert cli_module._interactive_resolve(FakeInquirer()) is True
    assert resolved_queries == ["qbeta coat protein", "anti her2 affibody"]


def test_interactive_resolve_defaults_to_first_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePrompt:
        def __init__(self, value: object) -> None:
            self.value = value

        def execute(self) -> object:
            return self.value

    class FakeInquirer:
        def __init__(self) -> None:
            self.select_defaults: list[Any] = []

        def text(self, *, message: str, default: str = "") -> FakePrompt:
            return FakePrompt(default)

        def select(
            self,
            *,
            message: str,
            choices: list[Any],
            default: Any | None = None,
        ) -> FakePrompt:
            self.select_defaults.append(default)
            return FakePrompt(default)

    class FakeMultiSourceResolver:
        def __init__(self, *, ignore_config_errors: bool = True) -> None:
            self.ignore_config_errors = ignore_config_errors

        def resolve(
            self,
            query: str,
            *,
            sources: tuple[str, ...],
            limit_per_source: int = 5,
        ) -> object:
            return MultiSourceResult(
                candidates=[
                    cli_module.ResolvedSequenceCandidate(
                        id=f"{query.upper().replace(' ', '_')}_1",
                        name=f"{query} first",
                        sequence="MKT",
                        source="rcsb",
                        source_url="https://www.rcsb.org/structure/1ABC",
                        score=1.0,
                    ),
                    cli_module.ResolvedSequenceCandidate(
                        id=f"{query.upper().replace(' ', '_')}_2",
                        name=f"{query} second",
                        sequence="MKT",
                        source="rcsb",
                        source_url="https://www.rcsb.org/structure/2ABC",
                        score=0.5,
                    ),
                ],
            )

    monkeypatch.setattr(cli_module, "MultiSourceResolver", FakeMultiSourceResolver)
    fake_inquirer = FakeInquirer()

    resolved = cli_module._interactive_resolve_sequences_for_request(
        fake_inquirer,
        "a fusion between qbeta coat protein and a her-2 nanobody",
    )

    assert [sequence.id for sequence in resolved] == [
        "QBETA_COAT_PROTEIN_1",
        "HER_2_NANOBODY_1",
    ]
    assert [default.id for default in fake_inquirer.select_defaults] == [
        "qbeta coat protein".upper().replace(" ", "_") + "_1",
        "her 2 nanobody".upper().replace(" ", "_") + "_1",
    ]


def test_interactive_candidate_picker_can_open_chrome_before_selecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = cli_module.ResolvedSequenceCandidate(
        id="9MTE_1",
        name="VHH nanobody",
        sequence="MKT",
        source="rcsb",
        source_url="https://www.rcsb.org/structure/9MTE",
        score=1.0,
    )
    second = cli_module.ResolvedSequenceCandidate(
        id="9MTE_2",
        name="Second nanobody",
        sequence="ACD",
        source="rcsb",
        source_url="https://www.rcsb.org/structure/9MTE",
        score=0.9,
    )

    class FakePrompt:
        def __init__(self, value: object) -> None:
            self.value = value

        def execute(self) -> object:
            return self.value

    class FakeInquirer:
        def __init__(self) -> None:
            self.responses: list[object] = [
                cli_module.OPEN_CANDIDATE_IN_CHROME,
                second,
                first,
            ]

        def select(
            self,
            *,
            message: str,
            choices: list[Any],
            default: Any | None = None,
        ) -> FakePrompt:
            return FakePrompt(self.responses.pop(0))

    opened_urls: list[str] = []
    monkeypatch.setattr(cli_module, "open_url_in_chrome", opened_urls.append)

    choice = cli_module._interactive_choose_candidate(
        FakeInquirer(),
        "anti her2 nanobody",
        [first, second],
    )

    assert choice == first
    assert opened_urls == ["https://www.rcsb.org/sequence/9MTE#entity-2"]


def test_candidate_label_shows_merged_evidence_and_ranked_browser_url() -> None:
    candidate = cli_module.ResolvedSequenceCandidate(
        id="P04626",
        accession="P04626",
        name="Receptor tyrosine-protein kinase erbB-2",
        sequence="MAKLETVTLGNIGKDGKQTLVLNPRGVN",
        source="uniprot",
        source_url="https://www.uniprot.org/uniprotkb/P04626/entry",
        organism="Homo sapiens",
        reviewed=True,
        final_score=0.42,
        evidence=(
            {
                "source": "local",
                "id": "HER2_LAB",
                "url": "local://HER2_LAB",
                "source_rank": 1,
            },
            {
                "source": "uniprot",
                "id": "P04626",
                "accession": "P04626",
                "url": "https://www.uniprot.org/uniprotkb/P04626/entry",
                "reviewed": True,
                "source_rank": 1,
            },
        ),
    )

    label = cli_module._candidate_label(candidate)

    assert "[local, uniprot reviewed] P04626" in label
    assert "confidence=high" in label
    assert "rank=0.420" in label
    assert (
        cli_module._candidate_browser_url(candidate)
        == "https://www.uniprot.org/uniprotkb/P04626/entry"
    )


def test_export_rejects_directory_output(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "export",
            str(FIXTURES / "simple_protein.yaml"),
            "--backend",
            "alphafold3",
            "--out",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 2
    assert "not a directory" in result.output


def test_run_dry_run_prepares_input_and_prints_command(tmp_path: Path) -> None:
    runner = CliRunner()
    run_dir = tmp_path / "run"

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run.yaml"),
            "--backend",
            "alphafold3-local",
            "--dry-run",
            "--out-dir",
            str(run_dir),
        ],
    )

    assert result.exit_code == 0
    assert (run_dir / "input.json").exists()
    assert "docker run --rm" in result.output
    assert "--json_path=/root/af_input/input.json" in result.output


def test_run_requires_dry_run_flag(tmp_path: Path) -> None:
    runner = CliRunner()
    run_dir = tmp_path / "run"

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run.yaml"),
            "--backend",
            "alphafold3-local",
            "--out-dir",
            str(run_dir),
        ],
    )

    assert result.exit_code == 2
    assert "pass --dry-run" in result.output
    assert not (run_dir / "input.json").exists()


def test_run_rejects_unsupported_runner_backend(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run.yaml"),
            "--backend",
            "alphafold3",
            "--dry-run",
            "--out-dir",
            str(tmp_path / "run"),
        ],
    )

    assert result.exit_code == 1
    assert "unsupported runner backend" in result.output


def test_run_rejects_output_dir_mismatch(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run_with_output_dir.yaml"),
            "--backend",
            "alphafold3-local",
            "--dry-run",
            "--out-dir",
            str(tmp_path / "different"),
        ],
    )

    assert result.exit_code == 1
    assert "CLI --out-dir must match YAML output_dir" in result.output


def test_run_accepts_absolute_out_dir_matching_yaml_output_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    monkeypatch.chdir(tmp_path)
    job = FIXTURES / "af3_dry_run_with_output_dir.yaml"
    out_dir = tmp_path / "runs" / "from_yaml"

    result = runner.invoke(
        app,
        [
            "run",
            str(job),
            "--backend",
            "alphafold3-local",
            "--dry-run",
            "--out-dir",
            str(out_dir),
        ],
    )

    assert result.exit_code == 0
    assert (out_dir / "input.json").exists()


def test_run_force_overwrites_generated_input(tmp_path: Path) -> None:
    runner = CliRunner()
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "input.json").write_text("{}", encoding="utf-8")

    result = runner.invoke(
        app,
        [
            "run",
            str(FIXTURES / "af3_dry_run.yaml"),
            "--backend",
            "alphafold3-local",
            "--dry-run",
            "--out-dir",
            str(run_dir),
            "--force",
        ],
    )

    assert result.exit_code == 0
    assert json.loads((run_dir / "input.json").read_text(encoding="utf-8"))["version"] == 4


def test_summarize_prints_af3_result_summary() -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        ["summarize", str(FIXTURES / "af3_outputs" / "hello_fold")],
    )

    assert result.exit_code == 0
    assert "job\tbackend\trank\tseed\tsample\tranking_score" in result.output
    assert "hello_fold\talphafold3\t1\t1234\t1\t0.910\t92.000" in result.output


def test_summarize_fails_on_invalid_af3_result_dir() -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        ["summarize", str(FIXTURES / "af3_outputs" / "missing_ranking")],
    )

    assert result.exit_code == 2
    assert "result error" in result.output
    assert "missing" in result.output


def test_server_writes_alphafold_server_json(tmp_path: Path) -> None:
    runner = CliRunner()
    out = tmp_path / "server.json"

    result = runner.invoke(
        app,
        ["server", str(FIXTURES / "simple_protein.yaml"), "--out", str(out)],
    )

    assert result.exit_code == 0
    assert "AlphaFold Server upload JSON" in result.output
    assert json.loads(out.read_text(encoding="utf-8"))[0]["dialect"] == "alphafoldserver"


def test_server_defaults_to_downloads_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    out = tmp_path / "home" / "Downloads" / "simple_protein.afserver.json"

    result = runner.invoke(app, ["server", str(FIXTURES / "simple_protein.yaml")])

    assert result.exit_code == 0
    assert str(out) in result.output
    assert json.loads(out.read_text(encoding="utf-8"))[0]["dialect"] == "alphafoldserver"


def test_server_fails_for_smiles_ligand(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        ["server", str(FIXTURES / "protein_ligand_smiles.yaml"), "--out", str(tmp_path / "x.json")],
    )

    assert result.exit_code == 2
    assert "does not support SMILES" in result.output


def test_browser_dry_run_prepares_carbonyl_session(tmp_path: Path) -> None:
    runner = CliRunner()
    out_dir = tmp_path / "browser"

    result = runner.invoke(
        app,
        [
            "browser",
            str(FIXTURES / "simple_protein.yaml"),
            "--out-dir",
            str(out_dir),
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    assert "prepared legacy Carbonyl debug session" in result.output
    assert "guided AlphaFold Server workflow uses manual upload JSON" in result.output
    assert f"Upload JSON absolute path: {(out_dir / 'alphafold_server.json').resolve()}" in (
        result.output
    )
    assert "may not expose a usable native file picker" in result.output
    assert "Google Sign-In may reject plain Carbonyl" in result.output
    assert "carbonyl https://alphafoldserver.com/" in result.output
    assert (
        json.loads((out_dir / "alphafold_server.json").read_text(encoding="utf-8"))[0]["dialect"]
        == "alphafoldserver"
    )
    assert (out_dir / "debug" / "session.json").exists()


def test_browser_dry_run_with_stealth_suppresses_oauth_warning(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "browser",
            str(FIXTURES / "simple_protein.yaml"),
            "--out-dir",
            str(tmp_path / "browser"),
            "--dry-run",
            "--carbonyl",
            "carbonyl-stealth",
        ],
    )

    assert result.exit_code == 0
    assert "Google Sign-In may reject plain Carbonyl" not in result.output
    assert "carbonyl-stealth https://alphafoldserver.com/" in result.output


def test_browser_dry_run_warns_for_non_exact_stealth_name(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "browser",
            str(FIXTURES / "simple_protein.yaml"),
            "--out-dir",
            str(tmp_path / "browser"),
            "--dry-run",
            "--carbonyl",
            "my-stealthy-carbonyl",
        ],
    )

    assert result.exit_code == 0
    assert "Google Sign-In may reject plain Carbonyl" in result.output


def test_browser_dry_run_rejects_smiles_ligand(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "browser",
            str(FIXTURES / "protein_ligand_smiles.yaml"),
            "--out-dir",
            str(tmp_path / "browser"),
            "--dry-run",
        ],
    )

    assert result.exit_code == 2
    assert "does not support SMILES" in result.output


def test_submit_help_shows_useful_options() -> None:
    # Introspect the command definition rather than the Rich-rendered `--help`
    # text: at narrow/headless terminal widths Rich hard-wraps option flags
    # (e.g. "--dry-run" across two lines), which made this assertion flaky on CI.
    from typer.main import get_command

    submit = get_command(app).commands["submit"]
    option_flags = {opt for param in submit.params for opt in param.opts}

    assert "Prepare AlphaFold Server Upload JSON" in (submit.help or "")
    assert {
        "--dry-run",
        "--browser",
        "--chrome",
        "--connect-only",
        "--port",
        "--timeout-hours",
    } <= option_flags


def test_submit_dry_run_prepares_upload_and_prints_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    out_dir = tmp_path / "submit"
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    result = runner.invoke(
        app,
        [
            "submit",
            str(EXAMPLES / "simple_protein.yaml"),
            "--out-dir",
            str(out_dir),
            "--dry-run",
            "--port",
            "9333",
            "--timeout-hours",
            "0.25",
        ],
    )

    assert result.exit_code == 0
    assert "prepared AlphaFold Server manual upload" in result.output
    assert "Manual AlphaFold Server steps" in result.output
    assert "FoldForge stopped here" in result.output
    assert "--remote-debugging-port" not in result.output
    assert (
        json.loads((out_dir / "alphafold_server.json").read_text(encoding="utf-8"))[0]["dialect"]
        == "alphafoldserver"
    )
    assert (out_dir / "events.jsonl").exists()


def test_submit_defaults_upload_json_to_downloads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    upload_json = tmp_path / "home" / "Downloads" / "simple_protein.afserver.json"

    result = runner.invoke(
        app,
        ["submit", str(FIXTURES / "simple_protein.yaml"), "--dry-run"],
    )

    assert result.exit_code == 0
    assert f"Upload JSON absolute path: {upload_json}" in result.output
    assert json.loads(upload_json.read_text(encoding="utf-8"))[0]["dialect"] == "alphafoldserver"


def test_submit_chrome_dry_run_prepares_upload_and_prints_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    out_dir = tmp_path / "submit"
    profile_dir = tmp_path / "chrome-profile"
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    result = runner.invoke(
        app,
        [
            "submit",
            str(EXAMPLES / "simple_protein.yaml"),
            "--out-dir",
            str(out_dir),
            "--browser",
            "chrome",
            "--chrome",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "--profile",
            str(profile_dir),
            "--profile-directory",
            "Profile 1",
            "--port",
            "9444",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    assert "Manual AlphaFold Server steps" in result.output
    assert "browser automation options are ignored" in result.output
    assert "Chrome user-data-dir" not in result.output
    assert "Chrome profile directory" not in result.output
    assert "Chrome executable" not in result.output
    assert "--remote-debugging-port" not in result.output


def test_submit_connect_only_dry_run_is_manual_handoff(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "submit",
            str(EXAMPLES / "simple_protein.yaml"),
            "--out-dir",
            str(tmp_path / "submit"),
            "--browser",
            "chrome",
            "--connect-only",
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    assert "Manual AlphaFold Server steps" in result.output
    assert "FoldForge stopped here" in result.output
    assert "Connect-only mode" not in result.output


def test_submit_json_chrome_dry_run_uses_existing_upload_json(tmp_path: Path) -> None:
    runner = CliRunner()
    upload_json = tmp_path / "upload.json"
    out_dir = tmp_path / "submit"
    profile_dir = tmp_path / "chrome-profile"
    upload_json.write_text(
        json.dumps(
            [
                {
                    "name": "from_json",
                    "modelSeeds": ["1"],
                    "sequences": [{"proteinChain": {"sequence": "MKT", "count": 1}}],
                    "dialect": "alphafoldserver",
                    "version": 1,
                }
            ]
        ),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        [
            "submit-json",
            str(upload_json),
            "--out-dir",
            str(out_dir),
            "--browser",
            "chrome",
            "--chrome",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "--profile",
            str(profile_dir),
            "--dry-run",
        ],
    )

    assert result.exit_code == 0
    assert "prepared AlphaFold Server manual upload" in result.output
    assert "Manual AlphaFold Server steps" in result.output
    assert (
        json.loads((out_dir / "alphafold_server.json").read_text(encoding="utf-8"))[0]["name"]
        == "from_json"
    )
    assert "manual_submit_json_session_prepared" in (out_dir / "events.jsonl").read_text(
        encoding="utf-8"
    )


def test_submit_dry_run_rejects_existing_artifacts_without_force(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    out_dir = tmp_path / "submit"
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    first = runner.invoke(
        app,
        [
            "submit",
            str(FIXTURES / "simple_protein.yaml"),
            "--out-dir",
            str(out_dir),
            "--dry-run",
        ],
    )
    second = runner.invoke(
        app,
        [
            "submit",
            str(FIXTURES / "simple_protein.yaml"),
            "--out-dir",
            str(out_dir),
            "--dry-run",
        ],
    )

    assert first.exit_code == 0
    assert second.exit_code == 2
    assert "pass --force" in second.output


def test_submit_dry_run_rejects_smiles_ligand(tmp_path: Path) -> None:
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "submit",
            str(FIXTURES / "protein_ligand_smiles.yaml"),
            "--out-dir",
            str(tmp_path / "submit"),
            "--dry-run",
        ],
    )

    assert result.exit_code == 2
    assert "does not support SMILES" in result.output


def test_submit_carbonyl_option_does_not_launch_browser(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(
        cli_module,
        "_find_carbonyl_or_exit",
        lambda executable: pytest.fail("manual submit should not resolve Carbonyl"),
    )

    result = runner.invoke(
        app,
        [
            "submit",
            str(FIXTURES / "simple_protein.yaml"),
            "--out-dir",
            str(tmp_path / "submit"),
            "--browser",
            "carbonyl",
        ],
    )

    assert result.exit_code == 0
    assert "Manual AlphaFold Server steps" in result.output
    assert "browser automation options are ignored" in result.output
